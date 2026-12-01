from __future__ import annotations

import logging
import os
import sys
import ctypes
from datetime import date
from pathlib import Path
from typing import Callable, TextIO

from .paths import REPO_ROOT


LEVEL_LABELS = {
    logging.DEBUG: "正常",
    logging.INFO: "正常",
    logging.WARNING: "警告",
    logging.ERROR: "异常",
    logging.CRITICAL: "异常",
}

ANSI_YELLOW = "\033[33m"
ANSI_RED = "\033[31m"
ANSI_RESET = "\033[0m"


class ChineseLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        record.xiaoxie_level = LEVEL_LABELS.get(record.levelno, "正常")
        return super().format(record)


class ChineseConsoleLogFormatter(ChineseLogFormatter):
    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        if record.levelno >= logging.ERROR:
            return f"{ANSI_RED}{message}{ANSI_RESET}"
        if record.levelno >= logging.WARNING:
            return f"{ANSI_YELLOW}{message}{ANSI_RESET}"
        return message


def _enable_windows_console_colors(stream: TextIO) -> None:
    if os.name != "nt" or (stream is not sys.stdout and stream is not sys.stderr):
        return
    try:
        handle_id = -11 if stream is sys.stdout else -12
        handle = ctypes.windll.kernel32.GetStdHandle(handle_id)
        mode = ctypes.c_ulong()
        if ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except (AttributeError, OSError):
        return


def reserve_daily_log_path(logs_dir: Path, day: date | None = None) -> Path:
    logs_dir.mkdir(parents=True, exist_ok=True)
    date_text = (day or date.today()).isoformat()
    existing_sequences = []
    for existing_path in logs_dir.glob(f"{date_text}-*.txt"):
        sequence_text = existing_path.stem.removeprefix(f"{date_text}-")
        if sequence_text.isdigit():
            existing_sequences.append(int(sequence_text))
    sequence = max(existing_sequences, default=0) + 1
    while True:
        path = logs_dir / f"{date_text}-{sequence}.txt"
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            sequence += 1
            continue
        os.close(descriptor)
        return path


class DailySessionFileHandler(logging.FileHandler):
    def __init__(self, logs_dir: Path, date_provider: Callable[[], date] = date.today) -> None:
        self.logs_dir = logs_dir
        self.date_provider = date_provider
        self.current_day = date_provider()
        self.current_path = reserve_daily_log_path(logs_dir, self.current_day)
        super().__init__(self.current_path, mode="a", encoding="utf-8")

    def emit(self, record: logging.LogRecord) -> None:
        current_day = self.date_provider()
        if current_day != self.current_day:
            if self.stream:
                self.stream.close()
            self.current_day = current_day
            self.current_path = reserve_daily_log_path(self.logs_dir, current_day)
            self.baseFilename = os.fspath(self.current_path.resolve())
            self.stream = self._open()
        else:
            Path(self.baseFilename).parent.mkdir(parents=True, exist_ok=True)
        super().emit(record)


def configure_runtime_logging(logs_dir: Path | None = None, stream: TextIO | None = None) -> DailySessionFileHandler:
    format_text = "[%(asctime)s] [%(xiaoxie_level)s] %(message)s"
    formatter = ChineseLogFormatter(
        format_text,
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_formatter = ChineseConsoleLogFormatter(format_text, datefmt="%Y-%m-%d %H:%M:%S")
    file_handler = DailySessionFileHandler(logs_dir or (REPO_ROOT / "logs"))
    file_handler.setFormatter(formatter)
    console_stream = stream or sys.stdout
    _enable_windows_console_colors(console_stream)
    console_handler = logging.StreamHandler(console_stream)
    console_handler.setFormatter(console_formatter)

    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
        handler.close()
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
        uvicorn_logger.setLevel(logging.WARNING)

    return file_handler
