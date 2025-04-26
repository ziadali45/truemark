"""Structured operational logging.

One JSON object per line — timestamp, level, logger, message and any
structured fields — to stderr by default, or to a file when
configured. The default level is WARNING so normal command output is
unchanged; operators raise it with ``--log-level`` or the
``TRUEMARK_LOG_LEVEL`` / ``TRUEMARK_LOG_FILE`` environment variables.
Logs are for operations, never a substitute for the audit trail in
the database.
"""

import contextvars
import json
import logging
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from truemark.validation import require_choice

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_LOGGER_NAME = "truemark"
_SENSITIVE = ("password", "token", "secret", "api_key", "authorization")
_CONTEXT: contextvars.ContextVar[dict[str, object] | None] = contextvars.ContextVar(
    "truemark_log_context", default=None
)


@contextmanager
def log_context(**fields: object) -> Iterator[None]:
    """Attach fields to every log line emitted inside the block."""
    token = _CONTEXT.set({**(_CONTEXT.get() or {}), **fields})
    try:
        yield
    finally:
        _CONTEXT.reset(token)


def _redact(fields: dict[str, object]) -> dict[str, object]:
    """Sensitive field values never reach a log line, whatever the caller did."""
    return {
        key: ("[redacted]" if any(word in key.lower() for word in _SENSITIVE) else value)
        for key, value in fields.items()
    }


class JsonFormatter(logging.Formatter):
    """Render each record as one JSON line with its structured fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(
                timespec="seconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        payload.update(_redact(dict(_CONTEXT.get() or {})))
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(_redact(fields))
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = record.exc_info[0].__name__
        return json.dumps(payload, sort_keys=True, default=str)


def parse_level(value: str) -> str:
    return require_choice("log level", value.strip().upper(), LEVELS)


def configure(level: str | None = None, log_file: str | None = None) -> logging.Logger:
    """Configure the truemark logger from flags, then environment."""
    level_name = parse_level(level or os.environ.get("TRUEMARK_LOG_LEVEL", "WARNING"))
    destination = log_file or os.environ.get("TRUEMARK_LOG_FILE")
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(level_name)
    logger.propagate = False
    for existing in list(logger.handlers):
        logger.removeHandler(existing)
        existing.close()
    handler: logging.Handler
    if destination:
        handler = logging.FileHandler(Path(destination), encoding="utf-8")
    else:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    return logger


def log_event(logger: logging.Logger, level: int, message: str, **fields: object) -> None:
    logger.log(level, message, extra={"fields": fields})
