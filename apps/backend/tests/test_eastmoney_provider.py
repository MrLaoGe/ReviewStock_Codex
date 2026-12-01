from __future__ import annotations

import sys
from http.client import RemoteDisconnected
from urllib.error import HTTPError
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.data_sources.cache import DataSourceCache  # noqa: E402
from xiaoxie3.data_sources.providers.eastmoney import EastmoneyProvider, _clist_json  # noqa: E402


class EastmoneyTransportTests(unittest.TestCase):
    def test_disconnect_retries_same_page_with_browser_header(self) -> None:
        payload = {"data": {"total": 1, "diff": [{"f12": "BK0486"}]}}
        with patch("xiaoxie3.data_sources.providers.eastmoney.http_json", side_effect=[RemoteDisconnected("closed"), payload]) as request, \
             patch("xiaoxie3.data_sources.providers.eastmoney.time.sleep"):
            self.assertEqual(_clist_json("https://push2.eastmoney.com/api/qt/clist/get?pn=2"), payload)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0], request.call_args_list[1])
        self.assertEqual(request.call_args.kwargs["user_agent"], "Mozilla/5.0")

    def test_http_rejection_is_not_retried(self) -> None:
        with patch("xiaoxie3.data_sources.providers.eastmoney.http_json", side_effect=HTTPError("https://push2.eastmoney.com", 403, "Forbidden", {}, None)) as request:
            with self.assertRaises(HTTPError):
                _clist_json("https://push2.eastmoney.com/api/qt/clist/get")
        self.assertEqual(request.call_count, 1)


class EastmoneyBoardListTests(unittest.TestCase):
    def test_board_list_uses_backup_host_when_primary_disconnects(self) -> None:
        calls: list[str] = []

        def fake_http_json(url: str, *args, **kwargs) -> dict:
            calls.append(url)
            if "push2delay.eastmoney.com" not in url:
                raise ConnectionError("closed")
            return {
                "data": {
                    "total": 1,
                    "diff": [
                        {
                            "f12": "BK1036",
                            "f14": "半导体",
                            "f2": 2730.6,
                            "f3": 9.85,
                            "f6": 520600196787,
                            "f104": 153,
                            "f105": 28,
                        }
                    ],
                }
            }

        with tempfile.TemporaryDirectory() as temp_dir:
            provider = EastmoneyProvider(DataSourceCache(Path(temp_dir)))
            with patch("xiaoxie3.data_sources.providers.eastmoney.http_json", side_effect=fake_http_json):
                rows, source, cached, age, payload = provider.board_list("industry", ttl_seconds=0)

        self.assertFalse(cached)
        self.assertIsNone(age)
        self.assertEqual(source, "东方财富板块列表")
        self.assertEqual(payload["total"], 1)
        self.assertEqual(rows[0]["f12"], "BK1036")
        self.assertEqual(rows[0]["f14"], "半导体")
        self.assertTrue(any("push2delay.eastmoney.com" in item for item in calls))


if __name__ == "__main__":
    unittest.main()
