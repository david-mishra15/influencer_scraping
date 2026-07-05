import logging
import sys
from pathlib import Path
from typing import Any

from loguru import logger

from config.settings import Settings


class InterceptHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def configure_logging(settings: Settings) -> None:
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    logger.remove()

    logger.add(
        sys.stdout,
        level=settings.log_level,
        serialize=settings.environment not in {"local", "test"},
        backtrace=settings.debug,
        diagnose=settings.debug,
    )
    logger.add(
        Path(settings.log_dir) / "application.log",
        level=settings.log_level,
        rotation=settings.log_rotation_size,
        retention=f"{settings.log_retention_days} days",
        compression="zip",
        serialize=True,
    )

    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)
    for noisy_logger in ("uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy_logger).handlers = [InterceptHandler()]
        logging.getLogger(noisy_logger).propagate = False


def get_logger(name: str) -> Any:
    return logger.bind(module=name)
