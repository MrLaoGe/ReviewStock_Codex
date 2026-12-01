from __future__ import annotations

import io
import logging
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.runtime_logging import (  # noqa: E402
    ANSI_RED,
    ANSI_RESET,
    ANSI_YELLOW,
    ChineseConsoleLogFormatter,
    ChineseLogFormatter,
    DailySessionFileHandler,
    configure_runtime_logging,
    reserve_daily_log_path,
)


class RuntimeLoggingTests(unittest.TestCase):
    def test_daily_log_path_uses_next_start_sequence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            logs_dir = Path(temp_dir)
            (logs_dir / "2026-07-20-1.txt").write_text("", encoding="utf-8")
            (logs_dir / "2026-07-20-3.txt").write_text("", encoding="utf-8")

            path = reserve_daily_log_path(logs_dir, date(2026, 7, 20))

            self.assertEqual(path.name, "2026-07-20-4.txt")

    def test_file_handler_opens_new_date_file_after_midnight(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            current_day = [date(2026, 7, 20)]
            handler = DailySessionFileHandler(Path(temp_dir), lambda: current_day[0])
            handler.setFormatter(ChineseLogFormatter("%(message)s"))
            logger = logging.Logger("test-daily-session-handler")
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)

            logger.info("午夜前")
            first_path = handler.current_path
            current_day[0] = date(2026, 7, 21)
            logger.info("午夜后")
            second_path = handler.current_path
            handler.close()

            self.assertEqual(first_path.name, "2026-07-20-1.txt")
            self.assertEqual(second_path.name, "2026-07-21-1.txt")
            self.assertEqual(first_path.read_text(encoding="utf-8").strip(), "午夜前")
            self.assertEqual(second_path.read_text(encoding="utf-8").strip(), "午夜后")

    def test_formatter_uses_chinese_status_labels(self) -> None:
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(ChineseLogFormatter("[%(xiaoxie_level)s] %(message)s"))
        logger = logging.Logger("test-runtime-logging")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

        logger.warning("数据源使用缓存")

        self.assertEqual(stream.getvalue().strip(), "[警告] 数据源使用缓存")

    def test_console_formatter_colors_warning_and_error(self) -> None:
        formatter = ChineseConsoleLogFormatter("[%(xiaoxie_level)s] %(message)s")
        warning = logging.LogRecord("test", logging.WARNING, "", 0, "缓存回退", (), None)
        error = logging.LogRecord("test", logging.ERROR, "", 0, "业务中断", (), None)

        self.assertEqual(formatter.format(warning), f"{ANSI_YELLOW}[警告] 缓存回退{ANSI_RESET}")
        self.assertEqual(formatter.format(error), f"{ANSI_RED}[异常] 业务中断{ANSI_RESET}")

    def test_configured_logger_writes_same_message_to_console_and_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            stream = io.StringIO()
            file_handler = configure_runtime_logging(Path(temp_dir), stream)

            logging.getLogger("xiaoxie-test").info("后端数据更新：指数行情")
            file_handler.flush()
            file_text = file_handler.current_path.read_text(encoding="utf-8")

            self.assertIn("[正常] 后端数据更新：指数行情", stream.getvalue())
            self.assertIn("[正常] 后端数据更新：指数行情", file_text)
            self.assertNotIn("\033[", file_text)
            logging.shutdown()


if __name__ == "__main__":
    unittest.main()
