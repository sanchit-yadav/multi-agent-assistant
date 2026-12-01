import sys

from loguru import logger as _logger

from core.config import settings

_logger.remove()
if settings.is_production:
    _logger.add(sys.stdout, level="INFO", serialize=True)
else:
    _logger.add(
        sys.stdout,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{module}</cyan> - <level>{message}</level>",
        level="DEBUG", colorize=True,
    )
logger = _logger
