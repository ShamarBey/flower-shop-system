"""Запуск: python -m flower_shop; host, port и параметры БД берутся из окружения."""

import logging
import sys

import uvicorn

from flower_shop.config.settings import ConfigurationError, load_settings
from flower_shop.main import create_app

logger = logging.getLogger("flower_shop")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = load_settings()
    except ConfigurationError as error:
        logger.error("[CONFIG] %s", error)
        sys.exit(1)
    logger.info("[CONFIG] Environment variables loaded successfully")
    logger.info("[HTTP] Server starting on %s:%d", settings.http_host, settings.http_port)
    uvicorn.run(create_app(settings), host=settings.http_host, port=settings.http_port, log_config=None)


if __name__ == "__main__":
    main()
