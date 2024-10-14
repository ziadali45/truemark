"""Serialising domain rows to CSV/JSON export files.

Exports are written ``0600`` and never overwrite an existing file unless
forced: an export is laboratory data leaving the database, and silently
clobbering the previous export destroys the copy someone may be auditing.
"""

import csv
import io
import json
import os
from dataclasses import dataclass
from pathlib import Path

from truemark.errors import ConflictError, ValidationError
from truemark.render import to_jsonable

Scalar = str | int | bool | None


@dataclass(frozen=True)
class ExportResult:
    entity: str
    format: str
    rows: int
    path: str | None
    content: str
    data: tuple[dict[str, Scalar], ...] = ()


def check_format(file_format: str) -> str:
    if file_format not in ("csv", "json"):
        raise ValidationError(f"format must be 'csv' or 'json', got {file_format!r}")
    return file_format


def serialize(rows: list[dict[str, Scalar]], columns: tuple[str, ...], file_format: str) -> str:
    check_format(file_format)
    for row in rows:
        if set(row) != set(columns):
            raise ValidationError(
                f"export row fields {sorted(row)} do not match columns {list(columns)}"
            )
    if file_format == "json":
        ordered = [{column: row[column] for column in columns} for row in rows]
        return json.dumps(to_jsonable(ordered), indent=2) + "\n"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: "" if row[column] is None else row[column] for column in columns})
    return buffer.getvalue()


def write_export(
    *,
    entity: str,
    rows: list[dict[str, Scalar]],
    columns: tuple[str, ...],
    file_format: str,
    output: Path | None,
    force: bool = False,
) -> ExportResult:
    content = serialize(rows, columns, file_format)
    data = tuple(dict(row) for row in rows)
    if output is None:
        return ExportResult(entity, file_format, len(rows), None, content, data)
    flags = os.O_CREAT | os.O_WRONLY | os.O_TRUNC
    if not force:
        flags |= os.O_EXCL
    try:
        fd = os.open(output, flags, 0o600)
    except FileExistsError:
        raise ConflictError(f"export file already exists: {output} (pass --force)") from None
    except OSError as exc:
        raise ValidationError(f"cannot write export {output}: {exc.strerror or exc}") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(output, 0o600)
    return ExportResult(entity, file_format, len(rows), str(output), content, data)
