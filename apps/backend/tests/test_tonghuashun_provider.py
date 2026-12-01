from __future__ import annotations

import sys
import unittest
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.data_sources.providers.tonghuashun import (  # noqa: E402
    _normalize_board_breadth_html,
    _normalize_concept_index_payload,
)


class TonghuashunConceptIndexTests(unittest.TestCase):
    def test_normalizes_board_advance_decline_and_breadth(self) -> None:
        html = """
        <dl><dt>涨跌家数</dt><dd>
          <span class="arr-rise-s">193</span>
          <span class="arr-fall-s">8</span>
        </dd></dl>
        """

        result = _normalize_board_breadth_html(html)

        self.assertEqual(result["advance_count"], 193)
        self.assertEqual(result["decline_count"], 8)
        self.assertEqual(result["breadth_ratio"], 96.0)

    def test_normalizes_current_quote_and_calculates_change_from_previous_close(self) -> None:
        current = (
            'callback({"48_886033":{"1":"20260721","7":"4927.203","8":"5258.383",'
            '"9":"4497.721","11":"5254.261","13":13543889000,"19":"618712400000.000",'
            '"dt":"1944","name":"\\u5171\\u5c01\\u88c5\\u5149\\u5b66(CPO)"}})'
        )
        minute = (
            'callback({"48_886033":{"name":"\\u5171\\u5c01\\u88c5\\u5149\\u5b66(CPO)",'
            '"pre":"4880.449","date":"20260721","data":"1500,5254.261,1,1,1"}})'
        )

        payload = _normalize_concept_index_payload("886033", current, minute)
        quote = payload["quote"]

        self.assertEqual(quote["trade_date"], "2026-07-21")
        self.assertEqual(quote["latest"], 5254.261)
        self.assertEqual(quote["change_pct"], 7.66)
        self.assertEqual(quote["updated_at"], "2026-07-21T19:44:00")

    def test_rejects_mismatched_trading_dates(self) -> None:
        current = 'callback({"48_886033":{"1":"20260721","11":"5254.261","dt":"1500"}})'
        minute = 'callback({"48_886033":{"pre":"4880.449","date":"20260720"}})'

        with self.assertRaisesRegex(ValueError, "日期不一致"):
            _normalize_concept_index_payload("886033", current, minute)


if __name__ == "__main__":
    unittest.main()
