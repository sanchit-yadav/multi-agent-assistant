import json
import sys

from loguru import logger as _logger

from core.config import settings
from core.guardrails import redact_pii
from core.request_context import get_request_id, get_request_user_id


def _patch_record(record: dict) -> None:
    extra = record["extra"]
    extra.setdefault("request_id", get_request_id())
    extra.setdefault("user_id", get_request_user_id())
    if extra.get("request_id") == "-":
        extra["request_id"] = get_request_id()
    if extra.get("user_id") == "-":
        extra["user_id"] = get_request_user_id()

    max_len = settings.observability.log_message_max_len
    record["message"] = redact_pii(str(record["message"]), max_len=max_len)

    if settings.is_production or settings.observability.log_json_enabled:
        payload = {
            "timestamp": record["time"].isoformat(),
            "level": record["level"].name,
            "module": record["module"],
            "request_id": extra["request_id"],
            "user_id": extra["user_id"],
            "message": record["message"],
        }
        extra["_json_line"] = json.dumps(payload, ensure_ascii=False)


def _json_formatter(record: dict) -> str:
    if "_json_line" in record["extra"]:
        return "{extra[_json_line]}\n"
    return (
        "<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | "
        "<cyan>{module}</cyan> | <magenta>{extra[request_id]}</magenta> - <level>{message}</level>\n"
    )


def configure_logger(sink=None) -> None:
    target_sink = sink if sink is not None else sys.stdout
    use_json = settings.is_production or settings.observability.log_json_enabled
    level = "INFO" if settings.is_production else "DEBUG"
    colorize = (sink is None) and (not use_json)
    fmt = "{extra[_json_line]}\n" if use_json else _json_formatter
    _logger.configure(
        patcher=_patch_record,
        handlers=[
            {
                "sink": target_sink,
                "format": fmt,
                "level": level,
                "colorize": colorize,
            }
        ],
    )


configure_logger()
logger = _logger
