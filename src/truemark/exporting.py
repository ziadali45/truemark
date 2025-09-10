"""Serialising domain rows to CSV/JSON export files.

Exports are written ``0600`` and never overwrite an existing file unless
forced: an export is laboratory data leaving the database, and silently
clobbering the previous export destroys the copy someone may be auditing.
"""

import csv
import io
import json
import os
import tempfile
from pathlib import Path
from typing import NamedTuple

from truemark.errors import ConflictError, ValidationError
from truemark.render import to_jsonable

Scalar = str | int | bool | None


class ExportResult(NamedTuple):
    entity: str
    format: str
    rows: int
    path: str | None
    content: str
    data: tuple[dict[str, Scalar], ...] = ()


def select_fields(sql: str, *, drop: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Field names from a query's select list (aliases win, tables stripped).

    Export queries state their columns once, in the SQL; deriving the
    field list from it keeps the file header and the query from drifting.
    Commas inside parentheses (``CAST(...)``) do not split fields.
    """
    select = sql.strip().removeprefix("SELECT").split(" FROM ")[0]
    parts, depth, current = [], 0, ""
    for char in select:
        depth += (char == "(") - (char == ")")
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    names = [part.rsplit(" AS ", 1)[-1].rsplit(".", 1)[-1].strip() for part in parts]
    return tuple(name for name in names if name not in drop)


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


def temp_sibling(directory: Path, prefix: str) -> Path:
    """A ``0600`` scratch file beside its destination, for atomic placement."""
    fd, name = tempfile.mkstemp(prefix=prefix, dir=directory)
    os.close(fd)
    os.chmod(name, 0o600)
    return Path(name)


def place_temp(temp: Path, destination: Path, *, force: bool) -> None:
    """Move a finished temp file onto its destination, never half-written.

    Without ``force`` an existing destination is refused (hard link, so the
    check and the placement are one step; exclusive-create copy where hard
    links are unavailable). With ``force`` the rename replaces atomically,
    so a reader sees the old file or the new one, never a partial write.
    """
    try:
        if force:
            os.replace(temp, destination)
        else:
            try:
                os.link(temp, destination)
            except FileExistsError:
                raise
            except OSError:
                fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                try:
                    with os.fdopen(fd, "wb") as out, temp.open("rb") as source:
                        while chunk := source.read(1024 * 1024):
                            out.write(chunk)
                except BaseException:
                    destination.unlink(missing_ok=True)
                    raise
            temp.unlink()
    except FileExistsError:
        temp.unlink(missing_ok=True)
        raise ConflictError(
            f"file already exists: {destination} (pass --force to overwrite)"
        ) from None
    os.chmod(destination, 0o600)


def write_text_atomic(destination: Path, content: str, *, force: bool = False) -> None:
    """Write text via a temp sibling + rename; failure leaves no partial file."""
    if not destination.parent.exists():
        raise ValidationError(f"cannot write {destination}: directory does not exist")
    temp = temp_sibling(destination.parent, ".truemark-export-")
    try:
        with temp.open("w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        place_temp(temp, destination, force=force)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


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
    try:
        write_text_atomic(output, content, force=force)
    except ConflictError:
        raise ConflictError(f"export file already exists: {output} (pass --force)") from None
    except OSError as exc:
        raise ValidationError(f"cannot write export {output}: {exc.strerror or exc}") from exc
    return ExportResult(entity, file_format, len(rows), str(output), content, data)
