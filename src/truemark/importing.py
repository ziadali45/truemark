"""Bulk import of master data from CSV or JSON files.

The whole file is unusable (exit 2) when it cannot be parsed at all;
individual bad rows are refused one by one inside savepoints while good
rows land, and the caller reports that partial outcome loudly. Unknown
fields are refused per row rather than silently dropped, because a
misspelled column name would otherwise import plausible-looking blanks.
"""

import csv
import io
import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from truemark.errors import TruemarkError, ValidationError
from truemark.store import Store
from truemark.validation import require_actor

Row = Mapping[str, object]


@dataclass(frozen=True)
class RowError:
    row: int
    code: str
    message: str


@dataclass(frozen=True)
class ImportReport:
    entity: str
    total: int
    imported: int
    failed: int
    created: tuple[str, ...]
    errors: tuple[RowError, ...]


def detect_format(path: Path, requested: str | None) -> str:
    if requested is not None:
        if requested not in ("csv", "json"):
            raise ValidationError(f"format must be 'csv' or 'json', got {requested!r}")
        return requested
    suffix = path.suffix.lower().lstrip(".")
    if suffix in ("csv", "json"):
        return suffix
    raise ValidationError(
        f"cannot tell import format from {path.name!r}; pass --format csv or --format json"
    )


def read_rows(path: Path, requested_format: str | None = None) -> list[dict[str, object]]:
    file_format = detect_format(path, requested_format)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValidationError(f"cannot read import file {path}: {exc.strerror or exc}") from exc
    rows = _parse_csv(text) if file_format == "csv" else _parse_json(text)
    if not rows:
        raise ValidationError(f"import file {path} contains no rows")
    return rows


def _parse_json(text: str) -> list[dict[str, object]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"import file is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise ValidationError("JSON import must be a list of objects")
    rows: list[dict[str, object]] = []
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise ValidationError(f"JSON row {index} is not an object")
        rows.append({str(key): value for key, value in item.items()})
    return rows


def _parse_csv(text: str) -> list[dict[str, object]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not any(name.strip() for name in reader.fieldnames):
        raise ValidationError("CSV import needs a header row naming the fields")
    headers = [name.strip() for name in reader.fieldnames]
    if len(set(headers)) != len(headers):
        raise ValidationError(f"CSV header has duplicate fields: {', '.join(headers)}")
    rows: list[dict[str, object]] = []
    for index, raw in enumerate(reader, start=2):
        if None in raw or any(value is None for value in raw.values()):
            raise ValidationError(f"CSV row {index} does not match the header field count")
        if all(not str(value).strip() for value in raw.values()):
            continue  # a blank line is layout, not a record
        pairs = zip(headers, reader.fieldnames, strict=True)
        rows.append({header: raw[original] for header, original in pairs})
    return rows


def check_fields(row: Row, *, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> None:
    unknown = sorted(set(row) - set(required) - set(optional))
    if unknown:
        raise ValidationError(f"unknown field(s): {', '.join(unknown)}")
    missing = [name for name in required if name not in row]
    if missing:
        raise ValidationError(f"missing field(s): {', '.join(missing)}")


def text_field(row: Row, name: str) -> str:
    value = row.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be text, got {type(value).__name__}")
    return value.strip()


def int_field(row: Row, name: str) -> int:
    value = row.get(name)
    if isinstance(value, bool):
        raise ValidationError(f"{name} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    raise ValidationError(f"{name} must be an integer, got {value!r}")


def run_import(
    store: Store,
    *,
    actor: str,
    entity: str,
    rows: list[dict[str, object]],
    create_one: Callable[[Row], str],
) -> ImportReport:
    """Create one record per row; a refused row never blocks its neighbours."""
    require_actor(actor)
    created: list[str] = []
    errors: list[RowError] = []
    with store.transaction():
        for index, row in enumerate(rows, start=1):
            try:
                with store.savepoint():
                    created.append(create_one(row))
            except TruemarkError as error:
                errors.append(RowError(row=index, code=error.code, message=error.message))
            except sqlite3.IntegrityError as exc:
                errors.append(RowError(row=index, code="conflict", message=str(exc)))
    return ImportReport(
        entity=entity,
        total=len(rows),
        imported=len(created),
        failed=len(errors),
        created=tuple(created),
        errors=tuple(errors),
    )
