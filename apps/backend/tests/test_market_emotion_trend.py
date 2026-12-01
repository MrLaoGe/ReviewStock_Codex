from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.contracts import EmotionBoardSnapshot, EmotionTimelinePoint, EmotionTrendComponent  # noqa: E402
from xiaoxie3 import market_monitor  # noqa: E402
from xiaoxie3.market_monitor import _classify_emotion_trend_stage  # noqa: E402


def _timeline(previous: int, latest: int) -> list[EmotionTimelinePoint]:
    return [
        EmotionTimelinePoint(date="2026-08-12", score=previous),
        EmotionTimelinePoint(date="2026-08-13", score=latest),
    ]


def _components(
    deltas: tuple[int, int, int],
    scores: tuple[int, int, int] = (40, 40, 40),
    opportunity_lines: tuple[int, int, int] = (20, 20, 20),
    risk_lines: tuple[int, int, int] = (75, 75, 75),
    local_bottom: bool = False,
    local_top: bool = False,
    price_changes: tuple[float | None, float | None, float | None] = (None, None, None),
) -> list[EmotionTrendComponent]:
    ids = (("shanghai", "上证"), ("chinext", "创业板"), ("star50", "科创板"))
    rows: list[EmotionTrendComponent] = []
    for index, ((index_id, label), delta) in enumerate(zip(ids, deltas, strict=True)):
        score = scores[index]
        price_change = price_changes[index]
        rows.append(
            EmotionTrendComponent(
                index_id=index_id,
                index_label=label,
                score=score,
                previous_score=score - delta,
                delta=delta,
                direction="上涨" if delta > 0 else "下降" if delta < 0 else "不动",
                price_change_pct=price_change,
                price_direction=(
                    "上涨"
                    if price_change and price_change > 0
                    else "下降"
                    if price_change and price_change < 0
                    else "不动"
                    if price_change == 0
                    else "数据不足"
                ),
                opportunity_line=opportunity_lines[index],
                risk_line=risk_lines[index],
                local_bottom=local_bottom,
                local_top=local_top,
            )
        )
    return rows


class EmotionTrendStageTests(unittest.TestCase):
    def test_low_score_with_three_rising_indexes_is_warming(self) -> None:
        result = _classify_emotion_trend_stage(_timeline(12, 35), _components((5, 4, 3), scores=(35, 32, 30)))

        self.assertEqual(result.stage, "升温")
        self.assertEqual(result.direction, "上涨")

    def test_rising_arbr_with_three_falling_prices_is_divergence(self) -> None:
        result = _classify_emotion_trend_stage(
            _timeline(32, 44),
            _components((12, 10, 5), scores=(44, 44, 27), price_changes=(-0.92, -3.69, -3.68)),
        )

        self.assertEqual(result.stage, "分化")
        self.assertIn("价格方向保护", result.evidence[0])
        self.assertIn("上证-0.92%", result.evidence[-1])

    def test_three_falling_indexes_are_cooling(self) -> None:
        result = _classify_emotion_trend_stage(_timeline(55, 48), _components((-2, -3, -4)))

        self.assertEqual(result.stage, "降温")

    def test_all_unchanged_is_oscillation(self) -> None:
        result = _classify_emotion_trend_stage(_timeline(40, 40), _components((0, 0, 0)))

        self.assertEqual(result.stage, "震荡")

    def test_mixed_directions_are_divergence(self) -> None:
        result = _classify_emotion_trend_stage(_timeline(40, 42), _components((3, -2, 1)))

        self.assertEqual(result.stage, "分化")

    def test_three_indexes_below_opportunity_lines_at_local_bottom_are_freezing(self) -> None:
        result = _classify_emotion_trend_stage(
            _timeline(18, 17),
            _components(
                (0, 0, 0),
                scores=(18, 19, 17),
                opportunity_lines=(20, 22, 20),
                local_bottom=True,
            ),
        )

        self.assertEqual(result.stage, "冰点")

    def test_three_indexes_above_risk_lines_at_local_top_are_climax(self) -> None:
        result = _classify_emotion_trend_stage(
            _timeline(80, 82),
            _components(
                (0, 0, 0),
                scores=(82, 84, 80),
                risk_lines=(75, 78, 76),
                local_top=True,
            ),
        )

        self.assertEqual(result.stage, "高潮")

    def test_report_date_is_applied_to_boards_and_composite_timeline(self) -> None:
        board_timeline = [
            EmotionTimelinePoint(date="2026-08-11", score=90),
            EmotionTimelinePoint(date="2026-08-12", score=30),
            EmotionTimelinePoint(date="2026-08-13", score=35),
        ]
        boards = [
            EmotionBoardSnapshot(
                index_id=index_id,
                index_code=index_id,
                index_name=label,
                index_label=label,
                timeline=board_timeline,
            )
            for index_id, label in (("shanghai", "上证"), ("chinext", "创业板"), ("star50", "科创板"))
        ]
        with patch.object(market_monitor, "list_emotion_boards", return_value=boards) as board_loader, patch.object(
            market_monitor,
            "get_current_composite_emotion_timeline",
            return_value=_timeline(30, 35),
        ) as composite_loader:
            result = market_monitor.get_emotion_trend_stage(end="2026-08-12")

        board_loader.assert_called_once_with(end="2026-08-12", limit=365)
        composite_loader.assert_called_once_with(end="2026-08-12")
        self.assertEqual(result.stage, "升温")


if __name__ == "__main__":
    unittest.main()
