"""Structured operational logging.

One JSON object per line — timestamp, level, logger, message and any
structured fields — to stderr by default, or to a file when
configured. The default level is WARNING so normal command output is
unchanged; operators raise it with ``--log-level`` or the
``TRUEMARK_LOG_LEVEL`` / ``TRUEMARK_LOG_FILE`` environment variables.
Logs are for operations, never a substitute for the audit trail in
the database.
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from truemark.errors import ValidationError

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_LOGGER_NAME = "truemark"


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
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        return json.dumps(payload, sort_keys=True)


def parse_level(value: str) -> str:
    cleaned = value.strip().upper()
    if cleaned not in LEVELS:
        raise ValidationError(f"log level must be one of: {', '.join(LEVELS)}; got {value!r}")
    return cleaned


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
