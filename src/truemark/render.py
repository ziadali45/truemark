"""Output rendering: domain objects to JSON-safe data and plain text.

Renderers format only; every derivation (decisions, totals, due dates) has
already happened in the domain layer before an object reaches this module.
"""

import dataclasses
import json
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any


def to_jsonable(value: Any) -> Any:
    if hasattr(value, "_asdict"):
        return {key: to_jsonable(item) for key, item in value._asdict().items()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: to_jsonable(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value != 0 else "0"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    return value


def render_json(payload: Any) -> str:
    return json.dumps(to_jsonable(payload), indent=2, sort_keys=True)


def format_scalar(value: Any) -> str:
    """Human text for one value: missing is '-', booleans are yes/no."""
    if value is None or value == "":
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def render_fields(payload: Any) -> str:
    """One ``key: value`` line per field for a single object."""
    data = to_jsonable(payload)
    if not isinstance(data, dict):
        return format_scalar(data)
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, list):
            lines.append(f"{key}: {len(value)} item(s)")
            for item in value:
                lines.append(f"  - {item}")
        else:
            lines.append(f"{key}: {format_scalar(value)}")
    return "\n".join(lines)


def render_table(rows: list[Any], columns: list[str]) -> str:
    if not rows:
        return "(none)"
    data = [to_jsonable(row) for row in rows]
    widths = {
        column: max(len(column), *(len(format_scalar(row.get(column))) for row in data))
        for column in columns
    }
    header = "  ".join(column.ljust(widths[column]) for column in columns)
    lines = [header, "  ".join("-" * widths[column] for column in columns)]
    for row in data:
        lines.append(
            "  ".join(format_scalar(row.get(column)).ljust(widths[column]) for column in columns)
        )
    return "\n".join(lines)
