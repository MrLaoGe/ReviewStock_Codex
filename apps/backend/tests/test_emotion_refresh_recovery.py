from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xiaoxie3 import market_emotion

SCRIPT = Path(__file__).resolve().parents[3] / "data/skills/current/review-site-builder/scripts/refresh_market_emotion.py"
spec = importlib.util.spec_from_file_location("emotion_refresh_recovery", SCRIPT)
refresh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refresh)


def test_history_failure_recovers_using_local_history_and_current_bar():
    rows = [{"t": "2026-10-09", "o": 100, "h": 105, "l": 95, "pc": 101}] * 26
    bar = {"t": "2026-10-12", "o": 102, "h": 106, "l": 100, "pc": 103}
    with patch.object(refresh, "today_value", return_value="2026-10-12"), \
         patch.object(refresh, "load_cached_payload", return_value=None), \
         patch.object(refresh, "load_cached_emotion", return_value=None), \
         patch.object(refresh, "load_existing_history", return_value=[]), \
         patch.object(refresh, "fetch_index_history", side_effect=RuntimeError("unavailable")), \
         patch.object(refresh, "load_prior_history", return_value=rows), \
         patch.object(refresh, "fetch_public_index_bar", return_value=(bar, {"source": "tencent"})), \
         patch.object(refresh, "write_json"), patch.object(refresh, "save_emotion") as save:
        result = refresh.refresh_index_date("shanghai", "2026-10-12", force=True)
        assert result["status"] == "refreshed"
        assert save.call_args.args[0] == "2026-10-12"


def test_missing_current_bar_does_not_relabel_old_history():
    rows = [{"t": "2026-10-09", "o": 100, "h": 105, "l": 95, "pc": 101}] * 26
    with patch.object(refresh, "today_value", return_value="2026-10-12"), \
         patch.object(refresh, "load_cached_payload", return_value=None), \
         patch.object(refresh, "load_cached_emotion", return_value=None), \
         patch.object(refresh, "load_existing_history", return_value=[]), \
         patch.object(refresh, "fetch_index_history", return_value=(rows, {})), \
         patch.object(refresh, "fetch_public_index_bar", return_value=(None, {})), \
         patch.object(refresh, "write_json"), patch.object(refresh, "save_emotion") as save:
        assert refresh.refresh_index_date("shanghai", "2026-10-12", force=True)["status"] == "missing"
        save.assert_not_called()


def test_weekend_does_not_generate_snapshot():
    with patch.object(refresh, "fetch_index_history") as fetch:
        assert refresh.refresh_index_date("shanghai", "2026-10-10", force=True)["status"] == "non_trading_day"
        fetch.assert_not_called()


def test_public_quote_rejects_wrong_date():
    values = ["0"] * 40
    values[30] = "20261009150000"
    raw = ('v="' + "~".join(values) + '";').encode("gbk")
    with patch.object(refresh.urllib.request, "urlopen") as request:
        request.return_value.read.side_effect = [json.dumps({"data": {}}).encode(), raw]
        row, meta = refresh.fetch_public_index_bar("2026-10-12", refresh.INDEXES["shanghai"])
        assert row is None
        assert len(meta["errors"]) == 2


def test_successful_process_without_snapshots_is_refresh_failure():
    with patch.object(market_emotion, "_load_snapshot_payload", return_value=None), \
         patch.object(market_emotion, "_latest_refresh_slot", return_value="15:00"), \
         patch.object(market_emotion, "_composite_snapshots_ready", return_value=False), \
         patch.object(market_emotion.subprocess, "run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = '{"missing": ["2026-10-12"]}'
        run.return_value.stderr = ""
        result = market_emotion.refresh_current_emotion_if_due(force=True)
        assert result["ok"] is False
        assert result["status"] == "failed"
