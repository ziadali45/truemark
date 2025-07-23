"""Structured operational logging, built on structlog.

One JSON object per line — timestamp, level, logger, message and
any structured fields — to stderr by default, or to a file when
configured. The default level is WARNING so normal command output
is unchanged; operators raise it with ``--log-level`` or the
``TRUEMARK_LOG_LEVEL`` / ``TRUEMARK_LOG_FILE`` environment
variables. Logs are for operations, never a substitute for the
audit trail in the database. Sensitive field values are redacted
by a processor, whatever the caller passed.
"""

import logging
import os
import sys
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

import structlog
from structlog.typing import EventDict, FilteringBoundLogger, WrappedLogger

from truemark.validation import require_choice

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_LEVEL_NUMBERS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}
_SENSITIVE = ("password", "token", "secret", "api_key", "authorization")
_open_file: TextIO | None = None


@contextmanager
def log_context(**fields: object) -> Iterator[None]:
    """Attach fields to every log line emitted inside the block."""
    with structlog.contextvars.bound_contextvars(**fields):
        yield


def _redact(
    _logger: WrappedLogger, _method: str, event_dict: EventDict
) -> MutableMapping[str, object]:
    """Sensitive field values never reach a log line."""
    for key in list(event_dict):
        if any(word in key.lower() for word in _SENSITIVE):
            event_dict[key] = "[redacted]"
    return event_dict


def _shape(
    _logger: WrappedLogger, _method: str, event_dict: EventDict
) -> MutableMapping[str, object]:
    """Stable output shape: message/level/logger keys, upper level."""
    event_dict["message"] = event_dict.pop("event", "")
    event_dict["level"] = str(event_dict.get("level", "")).upper()
    event_dict["logger"] = "truemark"
    return event_dict


def parse_level(value: str) -> str:
    return require_choice("log level", value.strip().upper(), LEVELS)


def configure(level: str | None = None, log_file: str | None = None) -> FilteringBoundLogger:
    """Configure structlog from flags, then environment."""
    global _open_file
    level_name = parse_level(level or os.environ.get("TRUEMARK_LOG_LEVEL", "WARNING"))
    destination = log_file or os.environ.get("TRUEMARK_LOG_FILE")
    if _open_file is not None:
        _open_file.close()
        _open_file = None
    stream: TextIO = sys.stderr
    if destination:
        # Handle lives until the next configure() closes it.
        _open_file = Path(destination).open("a", encoding="utf-8")  # noqa: SIM115
        stream = _open_file
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="time"),
            structlog.processors.format_exc_info,
            _redact,
            _shape,
            structlog.processors.JSONRenderer(sort_keys=True, default=str),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(_LEVEL_NUMBERS[level_name]),
        logger_factory=structlog.WriteLoggerFactory(file=stream),
        cache_logger_on_first_use=False,
    )
    logger: FilteringBoundLogger = structlog.get_logger("truemark")
    return logger


def log_event(logger: FilteringBoundLogger, level: int, message: str, **fields: object) -> None:
    """Emit one structured event at a stdlib logging level."""
    if level >= logging.CRITICAL:
        logger.critical(message, **fields)
    elif level >= logging.ERROR:
        logger.error(message, **fields)
    elif level >= logging.WARNING:
        logger.warning(message, **fields)
    elif level >= logging.INFO:
        logger.info(message, **fields)
    else:
        logger.debug(message, **fields)
    if _open_file is not None:
        _open_file.flush()
