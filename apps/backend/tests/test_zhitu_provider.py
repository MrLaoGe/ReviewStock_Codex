from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import Mock


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.data_sources.providers.zhitu import ZhituProvider, _change_pct  # noqa: E402


class ZhituProviderTests(unittest.TestCase):
    def test_pc_is_change_pct_and_zf_is_not_used_as_change_pct(self) -> None:
        payload = {"p": 3864.367, "yc": 3796.281, "pc": 1.7935, "zf": 3.1937}

        self.assertEqual(_change_pct(payload), 1.7935)

    def test_change_pct_falls_back_to_latest_over_previous_close(self) -> None:
        payload = {"p": 3864.367, "yc": 3796.281, "zf": 3.1937}

        self.assertEqual(_change_pct(payload), 1.7935)

    def test_index_quote_exposes_pc_as_change_pct(self) -> None:
        provider = ZhituProvider()
        provider.json = Mock(return_value=(
            {"p": 3864.367, "yc": 3796.281, "pc": 1.7935, "zf": 3.1937, "t": "2026-07-21 15:00:09"},
            "zhituapi",
            "https://api.zhituapi.com/hz/real/ssjy/000001.SH",
        ))

        quote, _source, _endpoint, _raw = provider.index_quote("000001.SH")

        self.assertIsNotNone(quote)
        self.assertEqual(quote["change_pct"], 1.7935)


if __name__ == "__main__":
    unittest.main()
