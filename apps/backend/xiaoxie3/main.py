from __future__ import annotations

import logging

import uvicorn

from .config import get_settings
from .runtime_logging import configure_runtime_logging


def main() -> None:
    settings = get_settings()
    file_handler = configure_runtime_logging()
    logger = logging.getLogger(__name__)
    logger.info("小蟹 3.0 后端正在启动，运行日志：%s", file_handler.current_path.name)
    try:
        uvicorn.run(
            "xiaoxie3.app:app",
            host=settings.server.host,
            port=settings.server.port,
            reload=False,
            log_config=None,
            access_log=False,
        )
    except Exception as exc:
        logger.error("小蟹 3.0 后端启动失败：%s", type(exc).__name__)
        raise
    finally:
        logger.info("小蟹 3.0 后端已停止")


if __name__ == "__main__":
    main()

